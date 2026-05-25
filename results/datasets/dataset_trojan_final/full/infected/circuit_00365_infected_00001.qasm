OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[5];
x q[4];
cx q[3],q[4];
mcphase(pi/4) q[1],q[4];
cx q[2],q[1];
ccx q[3],q[1],q[2];
cx q[0],q[2];
x q[0];
ccx q[4],q[2],q[0];
