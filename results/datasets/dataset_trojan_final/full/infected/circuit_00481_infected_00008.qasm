OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[5];
ccx q[0],q[2],q[3];
ccx q[1],q[2],q[4];
mcphase(pi/4) q[0],q[4];
ccx q[1],q[2],q[3];
ccx q[0],q[1],q[3];
x q[0];
x q[1];
x q[2];
ccx q[1],q[2],q[4];
cx q[0],q[4];
